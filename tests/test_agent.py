"""Capa de agentes: permisos, evidencia, propuestas (aplicar y deshacer), prioridades y trabajos. Sin GPU ni modelos."""

import copy
import json
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from craix.agent import policy as P
from craix.agent.evidence import to_relative
from craix.agent.policy import AgentError
from craix.agent.store import AgentStore
from craix.api.server import create_app
from craix.config import load_settings
from craix.detection.megadetector import FrameResult
from test_species import CIERVO, FAM_PEC, JABALI, PECARI, TATABRO, FakeClassifier, model_dir  # noqa: F401

AGENT = {"modelo": "modelo-prueba-1", "cliente": "pytest"}
WHY = "Se ve un segundo animal claramente separado del primero."
SLOTS = {"izq": 10, "der": 100}          # x en pixeles; imagen de 160x160


class SlotDetector:
    """Cada cuadro blanco de 30x30 es un animal. El de la derecha, si es gris, solo sale con umbral bajo."""
    device_name = "CPU (fake)"
    threshold = 0.5

    def detect(self, image_rgb, image_id="frame", threshold=None):
        a = np.asarray(image_rgb)
        thr = self.threshold if threshold is None else threshold
        mask = (a.min(axis=2) > 90).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(mask)
        h, w = mask.shape
        out = []
        for x, y, bw, bh, area in st[1:n]:
            if area < 100:
                continue
            conf = 0.9 if a[y + bh // 2, x + bw // 2].mean() > 200 else 0.3
            if conf >= thr:
                out.append({"category": "1", "conf": conf, "bbox": [x / w, y / h, bw / w, bh / h]})
        if a[..., 0].mean() - a[..., 1].mean() > 5 and thr <= 0.9:
            out.append({"category": "2", "conf": 0.9, "bbox": [0, 0, 1, 1]})
        return FrameResult(detections=out)


def frame(*slots):
    img = np.zeros((160, 160, 3), np.uint8)
    for name, value in slots:
        img[60:90, SLOTS[name]:SLOTS[name] + 30] = value
    return img


def video(path, img, frames=30):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 160))
    for _ in range(frames):
        vw.write(img)
    vw.release()


@pytest.fixture()
def env(tmp_path, model_dir, monkeypatch):  # noqa: F811
    from craix.api import folder_picker
    monkeypatch.setattr(folder_picker, "_STATE_FILE", tmp_path / "estado.json")
    data = tmp_path / "data"
    cam = data / "CAM1"
    cam.mkdir(parents=True)
    video(cam / "uno_de_dos.mp4", frame(("izq", 255), ("der", 150)))      # MegaDetector solo vera uno
    video(cam / "omitido.mp4", frame(("der", 150)))                       # lo da por vacio
    video(cam / "vacio.mp4", frame())
    cv2.imwrite(str(cam / "dos.jpg"), frame(("izq", 255), ("der", 255)))
    s = load_settings()
    s.raw = copy.deepcopy(s.raw)
    s.source = tmp_path / "settings.yaml"
    s.source.write_text("agente:\n  modo: propuesta\n", encoding="utf-8")
    s.raw["species"].update(model_dir=str(model_dir), country="COL", threshold=0.65)      # no los que la persona tenga guardados
    s.raw["agente"].update(modo="propuesta", auto_aprobar=[], muestreo_aleatorio=0)
    app = create_app(s)
    svc = app.state.agent
    svc.jobs._detector = SlotDetector()
    svc.engine._classifier = FakeClassifier()
    svc.orch.poll = 0.05
    P.authorize(str(data))
    e = Env(app, svc, data, s)
    e.detect()
    return e


class Env:
    def __init__(self, app, svc, data, settings):
        self.app, self.svc, self.data, self.settings = app, svc, data, settings
        self.http = TestClient(app)

    def op(self, name, ok=True, **args):
        r = self.http.post(f"/api/agent/op/{name}", json={"carpeta": str(self.data), "args": args})
        if not ok:
            assert r.status_code == 400, r.text
            return r.json()["detail"]
        assert r.status_code == 200, r.text
        return r.json()["datos"]

    def human(self, action, ok=True, **body):
        r = self.http.post(f"/api/agent/persona/{action}", json={"carpeta": str(self.data), "persona": "Ana", **body})
        assert (r.status_code == 200) == ok, r.text
        return r.json()["datos"] if ok else r.json()["detail"]

    def wait(self, jid, *states):
        for _ in range(400):
            j = self.op("get_job_status", trabajo=jid)
            if j["estado"] in states:
                return j
            time.sleep(0.05)
        raise AssertionError(j)

    def detect(self):
        j = self.op("start_detection", agente=AGENT)
        assert self.wait(j["id"], "terminado", "error")["estado"] == "terminado"
        for _ in range(200):                             # «terminado» se escribe un instante antes de que el hilo cierre
            if not self.svc.orch.active(self.data):
                break
            time.sleep(0.02)

    def records(self):
        return json.loads((self.data / "video_detections.json").read_text(encoding="utf-8"))

    def rec(self, name):
        return next(r for r in self.records() if r["original_name"] == name)

    def fid(self, name):
        return next(i["id"] for i in self.op("list_processed_files")["items"] if i["id"].endswith("/" + name))

    def crops(self, name):
        return [i["recorte"] for i in self.op("get_detection_results", ids=[self.fid(name)])[0]["individuos"]]

    def missing(self, name="uno_de_dos.mp4", box=(0.62, 0.37, 0.19, 0.19), **kw):
        return self.op("propose_missing_individual", id=self.fid(name), recuadros=[list(box)], justificacion=WHY,
                       segundo=1.0, agente=AGENT, **kw)

    def apply(self, pid, ok=True):
        r = self.human("aprobar", propuestas=[pid], aplicar=True)
        assert bool(r["aplicadas"]) == ok, r
        return r

    def to_species(self):
        ids = [i["id"] for i in self.op("list_processed_files", estado="pendiente")["items"]]
        if ids:
            self.svc.review.approve_many(self.data, ids, "Ana")
        j = self.op("start_species_classification", agente=AGENT)
        assert self.wait(j["id"], "terminado", "error")["estado"] == "terminado"


# ------------------------------------------------------------------ coordenadas
@pytest.mark.parametrize("box,fmt,kw,want", [
    ([0.1, 0.2, 0.3, 0.4], "relativo", {}, [0.1, 0.2, 0.3, 0.4]),
    ([64, 72, 128, 144], "pixeles", {"width": 640, "height": 360}, [0.1, 0.2, 0.2, 0.4]),
    ([0.4, 0.6, 0.1, 0.2], "esquinas_relativas", {}, [0.1, 0.2, 0.3, 0.4]),
    ([64, 72, 192, 216], "esquinas_pixeles", {"width": 640, "height": 360}, [0.1, 0.2, 0.2, 0.4]),
    ([0.5, 0.5, 0.5, 0.5], "relativo", {"region": [0.5, 0.0, 0.5, 0.5]}, [0.75, 0.25, 0.25, 0.25]),
    ([0.9, 0.9, 0.12, 0.12], "relativo", {}, [0.9, 0.9, 0.1, 0.1]),
])
def test_boxes_from_the_model_become_relative_to_the_frame(box, fmt, kw, want):
    assert to_relative(box, fmt, **kw) == pytest.approx(want, abs=1e-3)


@pytest.mark.parametrize("box,fmt", [([100, 50, 30, 30], "relativo"), ([10, 10, 5, 5], "pixeles"), ([0, 0, 0, 0], "relativo"),
                                     ([float("nan"), 0, 1, 1], "relativo"), ([0, 0, 1], "relativo"), ([0, 0, 1, 1], "otro")])
def test_invalid_boxes_are_rejected(box, fmt):
    with pytest.raises(AgentError):
        to_relative(box, fmt)


# ------------------------------------------------------------------ permisos
def test_only_authorized_folders_and_processed_media(env, tmp_path):
    other = tmp_path / "otra"
    other.mkdir()
    r = env.http.post("/api/agent/op/list_cameras", json={"carpeta": str(other)})
    assert r.status_code == 400 and "CARPETA_NO_AUTORIZADA" in r.json()["detail"]
    for bad in ("../secreto.jpg", "video_detections.json", "CAM1/ROI_animal_images/../../video_detections.json"):
        env.op("view_media", ok=False, id=bad)
    assert env.http.post("/api/agent/op/_start", json={"carpeta": str(env.data)}).status_code == 404
    assert env.http.post("/api/agent/op/list_cameras", json={"carpeta": str(env.data), "args": {"x": 1}}).status_code == 422
    assert env.http.get("/api/agent/ping", headers={"host": "malo.example"}).status_code == 403
    with pytest.raises(AgentError):
        P.authorize(str(tmp_path.anchor))


def test_consult_mode_changes_nothing(env):
    env.human("modo", modo="consulta")
    assert load_settings(env.settings.source).raw["agente"]["modo"] == "consulta"
    before = env.records()
    assert "modo «propuesta»" in env.op("propose_missing_individual", ok=False, id=env.fid("uno_de_dos.mp4"),
                                         recuadros=[[0.6, 0.3, 0.2, 0.2]], justificacion=WHY, agente=AGENT)
    env.op("start_detection", ok=False, agente=AGENT)
    env.op("get_video_contact_sheet", id=env.fid("uno_de_dos.mp4"))
    assert env.records() == before and AgentStore(env.data).proposals() == {}


def test_agent_cannot_apply_what_nobody_approved(env):
    p = env.missing()
    assert "ejecucion" in env.op("apply_review_batch", ok=False, agente=AGENT)
    env.human("modo", modo="ejecucion")
    r = env.op("apply_review_batch", propuestas=[p["id"]], agente=AGENT)
    assert not r["aplicadas"] and "aprobadas por una persona" in r["fallidas"][0]["error"]
    assert len(env.rec("uno_de_dos.mp4")["animales"]) == 1
    env.human("aprobar", ok=False, propuestas=[p["id"]], persona="  ")
    env.human("aprobar", ok=False, propuestas=[p["id"]], persona="IA · x")
    env.human("aprobar", propuestas=[p["id"]])
    assert env.op("apply_review_batch", agente=AGENT)["aplicadas"][0]["id"] == p["id"]


def test_people_are_not_sent(env):
    rec = env.rec("uno_de_dos.mp4")
    red = np.zeros((160, 160, 3), np.uint8)
    red[..., 2] = 200
    red[::2] = 0
    path = env.data / env.fid("uno_de_dos.mp4")
    assert (env.svc.ev.protect(path, rec, red) == red).all()                    # sin marca de persona no se toca
    rec["conteo"]["con_persona"] = True
    assert not (env.svc.ev.protect(path, rec, red) == red).all()                # difuminada
    with pytest.raises(AgentError):
        env.svc.ev.protect(env.data / "CAM1" / "people_videos" / "x.mp4", None, red)


# ------------------------------------------------------------------ evidencia
def test_visual_tools_return_images(env):
    fid = env.fid("uno_de_dos.mp4")

    def post(name, **args):
        r = env.http.post(f"/api/agent/op/{name}", json={"carpeta": str(env.data), "args": args}).json()
        import base64
        return r["datos"], [cv2.imdecode(np.frombuffer(base64.b64decode(i["b64"]), np.uint8), 1) for i in r["imagenes"]]
    d, im = post("view_media", id=fid, segundos=[0.5, 1.5], cuadricula=True)
    assert [v["cuadro"] for v in d["vistas"]] == [6, 16] and im[0].shape[:2] == (160, 160)
    d, im = post("view_media", id=fid, segundos=[1], region=[0.5, 0.25, 0.5, 0.5], recuadros=False)
    assert im[0].shape[:2] == (80, 80)
    d, im = post("get_video_contact_sheet", id=fid, cuadros=9)
    assert len(d["cuadros_mostrados"]) == 9 and len(im) == 1
    d, im = post("detect_animals_in_frame", id=fid, segundo=1, umbral=0.15)
    assert [x["ya_registrado"] for x in d["detecciones"]] == ["a1", None]
    d, im = post("preview_bounding_box", id=fid, recuadro=[0.55, 0.3, 0.3, 0.3], segundo=1, ajustar=True)
    assert d["recuadro"] == pytest.approx([0.625, 0.375, 0.1875, 0.1875], abs=0.02) and len(im) == 2
    d, _ = post("get_animal_crop", ids=env.crops("dos.jpg"))
    assert len(d["recortes"]) == 2 and "prediccion" not in json.dumps(d["recortes"])


# ------------------------------------------------------------------ propuestas: aplicar y deshacer
def test_missing_individual_full_cycle(env):
    before = env.rec("uno_de_dos.mp4")
    p = env.missing()
    assert env.rec("uno_de_dos.mp4") == before                                   # proponer no cambia el registro
    assert p["datos"]["conteo_propuesto"] == 2 and p["estado"] == "pendiente"
    prelim = env.op("classify_animal_crop", propuesta=p["id"])
    assert prelim["recortes"][0]["prediccion"] == "familia Pecarí"
    env.apply(p["id"])
    rec = env.rec("uno_de_dos.mp4")
    assert [a["animal_id"] for a in rec["animales"]] == [1, 2] and rec["conteo"]["individuos_revisado"] == 2
    assert rec["conteo"]["individuos_modelo"] == 1                                # la prediccion original se conserva
    new = rec["animales"][1]
    assert new["frame_number"] == p["cuadro"] == 11 and new["revisor"] == "Ana"
    assert new["propuesto_por"]["agente"]["modelo"] == AGENT["modelo"] and new["megadetector_confidence"] is None
    crop = cv2.imread(new["roi_filepath"])
    assert 40 <= crop.shape[1] <= 50                                              # 30 px x 1,5, como la Etapa 1
    env.human("deshacer", propuestas=[p["id"]])
    rec = env.rec("uno_de_dos.mp4")
    assert [a["animal_id"] for a in rec["animales"]] == [1] and rec["conteo"] == before["conteo"]
    events = [h["evento"] for h in env.op("get_review_history", propuesta=p["id"])["items"]]
    assert events == ["deshecha", "aplicada", "aprobada", "propuesta"]


def test_same_individual_is_not_added_twice(env):
    msg = env.op("propose_missing_individual", ok=False, id=env.fid("uno_de_dos.mp4"), recuadros=[[0.07, 0.38, 0.18, 0.18]],
                 justificacion=WHY, segundo=1, agente=AGENT)
    assert "a1" in msg
    p = env.missing()
    assert p["id"] in env.op("propose_missing_individual", ok=False, id=env.fid("uno_de_dos.mp4"),
                              recuadros=[[0.62, 0.37, 0.19, 0.19]], justificacion=WHY, segundo=1.5, agente=AGENT)


def test_missed_animal_in_empty_file_moves_it_and_undo_restores(env):
    before = env.records()
    p = env.missing("omitido.mp4")
    assert p["datos"]["cambia_clasificacion"]
    env.apply(p["id"])
    assert env.fid("omitido.mp4") == "CAM1/detected_videos/omitido.mp4" and env.rec("omitido.mp4")["animales"][0]["propuesto_por"]
    env.human("deshacer", propuestas=[p["id"]])
    assert env.fid("omitido.mp4") == "CAM1/no_animals_videos/omitido.mp4" and env.records() == before


def test_duplicate_count_false_positive_and_recrop(env):
    a, b = env.crops("dos.jpg")
    before = env.rec("dos.jpg")
    p = env.op("propose_duplicate_removal", recorte=b, mismo_que=a, justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    assert len(env.rec("dos.jpg")["animales"]) == 1 and env.rec("dos.jpg")["conteo"]["individuos_revisado"] == 1
    env.human("deshacer", propuestas=[p["id"]])
    assert env.rec("dos.jpg") == before

    p = env.op("propose_individual_count", id=env.fid("dos.jpg"), conteo=5, justificacion=WHY, agente=AGENT)
    assert p["advertencias"]
    env.apply(p["id"])
    assert env.rec("dos.jpg")["conteo"]["individuos_revisado"] == 5
    r = env.op("propose_crop_replacement", recorte=a, recuadro=[0.05, 0.35, 0.21, 0.21], justificacion=WHY, ajustar=False,
               agente=AGENT)
    env.apply(r["id"])
    rec = env.rec("dos.jpg")
    assert [x["animal_id"] for x in rec["animales"]] == [2, 3] and rec["conteo"]["individuos_revisado"] == 5
    env.human("deshacer", propuestas=[r["id"]])
    env.human("deshacer", propuestas=[p["id"]])
    assert env.rec("dos.jpg")["conteo"] == before["conteo"]
    assert [x["animal_id"] for x in env.rec("dos.jpg")["animales"]] == [1, 2]

    p = env.op("propose_detection_correction", id=env.fid("dos.jpg"), justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    assert "no_animals_images" in env.fid("dos.jpg")
    env.human("deshacer", propuestas=[p["id"]])
    assert "detected_images" in env.fid("dos.jpg") and len(env.rec("dos.jpg")["animales"]) == 2


def test_stale_proposal_does_not_overwrite_a_human(env):
    p = env.missing()
    q = env.op("propose_individual_count", id=env.fid("uno_de_dos.mp4"), conteo=2, justificacion=WHY, agente=AGENT)
    env.svc.review.decide(env.data, env.fid("uno_de_dos.mp4"), "aprobar", "Luis", count=3)
    assert "obsoleta" in env.apply(p["id"], ok=False)["fallidas"][0]["error"]
    env.apply(q["id"], ok=False)
    assert env.rec("uno_de_dos.mp4")["conteo"]["individuos_revisado"] == 3


def test_sibling_proposals_survive_each_other(env):
    p = env.missing()
    q = env.op("propose_individual_count", id=env.fid("uno_de_dos.mp4"), conteo=2, justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    env.apply(q["id"])
    items = {i["id"]: i for i in env.op("list_processed_files")["items"]}
    assert items[env.fid("uno_de_dos.mp4")]["estado"] == "aprobado"


def test_undo_in_the_interface_and_from_the_proposal_agree(env):
    p = env.op("propose_detection_correction", id=env.fid("dos.jpg"), justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    env.svc.review.undo(env.data, "Ana")                                          # Ctrl+Z en la interfaz
    before = env.records()
    env.human("deshacer", propuestas=[p["id"]])
    assert env.records() == before


def test_bulk_approval_is_critical_when_massive_and_skips_changed(env):
    ids = [i["id"] for i in env.op("list_processed_files")["items"]]
    env.settings.raw["agente"]["umbral_masivo"] = 2
    p = env.op("propose_detection_approval", ids=ids, justificacion=WHY, agente=AGENT)
    assert p["critica"]
    q = env.op("propose_individual_count", id=env.fid("dos.jpg"), conteo=2, justificacion=WHY, agente=AGENT)
    assert "alerta" in env.human("aprobar", ok=False, propuestas=[p["id"], q["id"]])
    env.svc.review.decide(env.data, env.fid("vacio.mp4"), "aprobar", "Luis")
    r = env.apply(p["id"])["aplicadas"][0]["resultado"]
    assert r == {"aprobados": len(ids) - 1, "omitidos_por_cambios": 1}
    env.human("deshacer", propuestas=[p["id"]])
    assert [i["id"] for i in env.op("list_processed_files", estado="aprobado")["items"]] == [env.fid("vacio.mp4")]


# ------------------------------------------------------------------ especies
def test_species_correction_and_previous_review_restored(env):
    env.to_species()
    c1, c2 = env.crops("dos.jpg")
    env.svc.species.decide(env.data, c1, "aceptar", "Luis", comment="ok")
    before = env.records()
    p = env.op("propose_species_correction", recorte=c1, etiqueta=PECARI.split(";")[0], justificacion=WHY,
               rasgos="collar claro", a_ciegas=True, agente=AGENT)
    assert p["critica"] and any("Luis" in m for m in p["motivos_criticos"])
    env.apply(p["id"])
    rev = env.rec("dos.jpg")["animales"][0]["identificacion"]["revision"]
    assert rev["etiqueta"] == PECARI and rev["revisor"] == "Ana" and "modelo-prueba-1" in rev["comentario"]
    assert env.rec("dos.jpg")["animales"][0]["identificacion"]["modelo"]["etiqueta"] == FAM_PEC
    env.human("deshacer", propuestas=[p["id"]])
    assert env.records() == before
    env.op("propose_species_correction", ok=False, recorte=c2, etiqueta="inventada", justificacion=WHY, agente=AGENT)
    out = env.op("propose_species_correction", recorte=c2, etiqueta=CIERVO, justificacion=WHY, agente=AGENT)
    assert any("excepcional" in m for m in out["motivos_criticos"])


def test_accept_species_batch_and_statistics(env):
    env.to_species()
    crops = env.crops("dos.jpg") + env.crops("uno_de_dos.mp4")
    p = env.op("propose_species_acceptance", recortes=crops, justificacion=WHY, agente=AGENT)
    env.apply(p["id"])
    assert env.op("get_statistics", tipo="procesamiento")["etapas"]["species"]["done"]
    assert env.op("get_statistics", tipo="especies")["especies"][0]["verificados"] == 3
    assert env.op("get_statistics", tipo="revision")["aceptacion_pct"] == 100
    env.op("get_statistics", tipo="rendimiento"), env.op("get_statistics", tipo="actividad")
    assert env.op("get_similar_records", etiqueta=FAM_PEC)["total"] == 3
    for k in ("especies", "camaras", "actividad"):
        assert env.op("generate_chart", tipo=k)["archivo"].endswith(".png")
    rep = env.op("generate_campaign_report", agente=AGENT)
    assert "familia Pecarí" in open(rep["resumen_md"], encoding="utf-8").read()
    assert "lat" not in json.dumps(env.op("get_statistics", tipo="actividad"))
    env.human("deshacer", propuestas=[p["id"]])
    assert env.op("get_species_predictions", ids=crops)[0]["estado"] == "pendiente"


def test_policy_approval_is_never_shown_as_human(env):
    env.settings.raw["agente"].update(modo="ejecucion", auto_aprobar=["especie", "duplicado"])
    env.to_species()
    c1, c2 = env.crops("dos.jpg")
    p = env.op("propose_species_correction", recorte=c1, etiqueta=JABALI, justificacion=WHY, agente=AGENT)
    assert p["critica"] and p["estado"] == "pendiente"                            # primer registro: espera a una persona
    d = env.op("propose_duplicate_removal", recorte=c2, mismo_que=c1, justificacion=WHY, agente=AGENT)
    assert d["estado"] == "aprobada" and not d["validacion"]["humana"]
    env.settings.raw["agente"]["auto_aprobar"] = []
    assert env.op("apply_review_batch", agente=AGENT)["fallidas"]                 # la politica dejo de regir
    env.settings.raw["agente"]["auto_aprobar"] = ["duplicado"]
    assert env.op("apply_review_batch", agente=AGENT)["aplicadas"]
    assert env.rec("dos.jpg")["animales_eliminados"][0]["eliminado"]["revisor"] == "IA · modelo-prueba-1"


# ------------------------------------------------------------------ prioridades
def test_recheck_finds_missed_animals_and_ranks_them_first(env):
    j = env.op("start_recheck", agente=AGENT)
    j = env.wait(j["id"], "terminado", "error")
    assert j["estado"] == "terminado" and j["resultados"]["reanalisis"]["con_posibles_omitidos"] == 2
    c = env.op("get_review_candidates")
    assert {i["id"].split("/")[-1] for i in c["items"]} == {"omitido.mp4", "uno_de_dos.mp4"}
    assert all("omitido" in i["motivos"][0] for i in c["items"])
    s = env.op("get_detection_results", ids=[env.fid("omitido.mp4")])[0]["reanalisis"]["sin_registrar"][0]
    env.missing("omitido.mp4", box=s["recuadro"])
    env.op("mark_reviewed", ids=[env.fid("uno_de_dos.mp4")], fase="deteccion", agente=AGENT)
    assert env.op("get_review_candidates")["total"] == 0
    assert env.op("get_review_candidates", exhaustiva=True, incluir_revisados=True)["total"] == 3
    page = env.op("get_review_candidates", exhaustiva=True, limite=1)
    assert len(page["items"]) == 1 and page["siguiente"] == 1


def test_species_candidates_explain_why_without_the_prediction(env):
    env.to_species()
    c = env.op("get_review_candidates", fase="especies")
    assert c["total"] == 3 and "familia" in c["items"][0]["motivos"][0] and "prediccion" not in c["items"][0]
    assert env.op("get_review_candidates", fase="especies", taxon="Tayassuidae")["total"] == 3
    assert env.op("get_review_candidates", fase="especies", taxon="felidae")["total"] == 0


# ------------------------------------------------------------------ trabajos
def test_campaign_waits_for_people_and_finishes(env):
    j = env.op("start_campaign_processing", hasta="reporte", agente=AGENT)
    j = env.wait(j["id"], "esperando_revision", "error")
    assert j["etapa"] == "revision" and j["progreso"]["pendientes"] == 4
    assert not env.svc.busy()
    env.svc.review.approve_many(env.data, [i["id"] for i in env.op("list_processed_files")["items"]], "Ana")
    for _ in range(200):
        k = env.op("get_job_status", trabajo=j["id"])
        if k["etapa"] == "revision_especies" or k["estado"] == "error":
            break
        time.sleep(0.05)
    assert k["estado"] == "esperando_revision", k
    env.svc.species.approve_many(env.data, env.crops("dos.jpg") + env.crops("uno_de_dos.mp4"), "Ana")
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"


def test_a_job_that_waits_for_the_person_does_not_block_the_other_cameras(env):
    """El trabajo ya termino de procesar y solo espera la revision: «Procesar las otras cámaras» debe arrancar."""
    (env.data / "CAM2").mkdir()
    video(env.data / "CAM2" / "nuevo.mp4", frame(("izq", 255)))
    old = env.op("start_campaign_processing", camaras=["CAM1"], hasta="reporte", agente=AGENT)
    env.wait(old["id"], "esperando_revision")
    new = env.op("start_detection", agente=AGENT)
    assert env.wait(new["id"], "terminado", "error")["estado"] == "terminado"
    assert not any(c.pending_videos for c in env.svc.folders.scan(env.data))
    assert env.op("get_job_status", trabajo=old["id"])["estado"] == "esperando_revision"             # sigue esperando: no se pierde
    assert env.svc.orch.covered(env.data) == {"CAM1"}
    whole = env.op("start_campaign_processing", hasta="reporte", agente=AGENT)                                        # este ya incluye lo del primero
    assert env.op("get_job_status", trabajo=old["id"])["estado"] == "cancelado"
    env.wait(whole["id"], "esperando_revision")
    env.op("cancel_processing", trabajo=whole["id"])


def test_pause_resume_failures_and_interrupted(env):
    for k in range(4):
        video(env.data / "CAM1" / f"nuevo{k}.mp4", frame(("izq", 255)))
    (env.data / "CAM1" / "danado.mp4").write_bytes(b"esto no es un video")
    slow = env.svc.jobs._detector.detect

    def detect(*a, **k):
        time.sleep(0.05)
        return slow(*a, **k)
    env.svc.jobs._detector.detect = detect
    j = env.op("start_detection", agente=AGENT)
    env.wait(j["id"], "en_curso")
    assert env.op("pause_processing", trabajo=j["id"])["estado"] == "pausado"
    assert not env.svc.jobs.is_running() and env.op("get_pending_files")["total"]
    env.op("resume_processing", trabajo=j["id"])
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"
    e = env.op("get_processing_errors")
    assert e["fallidos"] == [{"camara": "CAM1", "archivo": "danado.mp4"}] and e["errores"]
    video(env.data / "CAM1" / "danado.mp4", frame())
    assert env.wait(env.op("retry_failed_files", agente=AGENT)["id"], "terminado", "error")["estado"] == "terminado"
    assert env.op("get_processing_errors")["fallidos"] == []
    # crAIX se cerro a mitad de un trabajo: al volver queda interrumpido, no «en curso»
    AgentStore(env.data).update_table("trabajos", {"T-x": {**j, "id": "T-x", "estado": "en_curso"}})
    assert env.op("get_job_status", trabajo="T-x")["estado"] == "interrumpido"


def test_page_and_existing_undo_still_work(env):
    assert "Decisiones de INGA" in env.http.get("/agente").text
    p = env.missing()
    assert env.http.get("/api/agent/evidencia", params={"carpeta": str(env.data), "nombre": p["evidencia"]["contexto"]}).status_code == 200
    assert env.http.get("/api/agent/evidencia", params={"carpeta": str(env.data), "nombre": "../propuestas.json"}).status_code == 404
    _ = TATABRO


def test_person_stops_second_pass(env):
    """Detener en pantalla la segunda pasada pausa el trabajo y le dice al agente que no lo retome por su cuenta."""
    real = env.svc.ev.reanalyze

    def slow(*a, **k):
        time.sleep(0.3)
        return real(*a, **k)
    env.svc.ev.reanalyze = slow
    j = env.op("start_recheck", repetir=True, agente=AGENT)
    for _ in range(200):
        if env.svc.jobs.visible is not None and env.svc.jobs.visible.job_id == j["id"]:
            break
        time.sleep(0.02)
    assert env.svc.jobs.visible.to_dict()["title"] == "Buscando omitidos"
    assert env.svc.jobs.cancel_visible()
    k = env.wait(j["id"], "pausado", "terminado")
    assert k["estado"] == "pausado" and "No lo retome sin que ella lo pida" in k["mensaje"]
    env.op("resume_processing", trabajo=j["id"])
    assert env.wait(j["id"], "terminado", "error")["estado"] == "terminado"


def test_cards_show_real_reliability_and_only_after_agent_work(env):
    get = lambda n, **q: env.http.get(f"/api/agent/{n}", params={"carpeta": str(env.data), **q}).json()       # noqa: E731
    assert get("pendientes") == {"comportamiento": {"total": 0, "clave": ""}, "archivos": [], "otras": [], "activo": False, "total": 0, "ids": [], "simples": [], "propuesto": {}}
    p = env.missing("uno_de_dos.mp4")
    r = get("pendientes")
    assert r["activo"] and r["ids"] == [p["id"]]
    c = get("tarjeta", propuesta=p["id"])
    assert c["fiabilidad"] == {"valor": 0.3, "fuente": "MegaDetector"} and "huella" not in c
    env.svc.activity.rows.clear()                                                # crAIX se abrio de nuevo: nadie ha trabajado
    assert not get("pendientes")["activo"] and get("pendientes")["total"] == 1
    ids = [i["id"] for i in env.op("list_processed_files")["items"]]
    q = env.op("propose_detection_approval", ids=ids, justificacion=WHY, confianza=0.9, agente=AGENT)
    c = get("tarjeta", propuesta=q["id"])
    assert c["fiabilidad"] == {"valor": 0.9, "fuente": "la IA"} and c["fotos"]
    env.http.post("/api/agent/persona/rechazar", json={"carpeta": str(env.data), "persona": "Ana", "propuestas": [q["id"]]})
    q = env.op("propose_detection_approval", ids=ids, justificacion=WHY, agente=AGENT)
    assert get("tarjeta", propuesta=q["id"])["fiabilidad"]["fuente"] == "MegaDetector"
    assert env.http.get(f"/api/review/file", params={"data_folder": str(env.data), "id": c["fotos"][0]}).status_code == 200


def test_first_pass_notes_faint_animals_without_a_second_pass(env):
    s = AgentStore(env.data).table("senales")
    assert s and all(v["origen"] == "primera_pasada" for v in s.values())
    assert {k.split("/")[-1] for k, v in s.items() if v["sin_registrar"]} == {"omitido.mp4", "uno_de_dos.mp4"}
    looked = []
    env.svc.ev.reanalyze, real = lambda *a, **k: looked.append(a[1]) or real(*a, **k), env.svc.ev.reanalyze
    j = env.wait(env.op("start_recheck", agente=AGENT)["id"], "terminado", "error")
    assert j["resultados"]["reanalisis"] == {"archivos": 0, "ya_mirados_en_la_deteccion": 4, "con_posibles_omitidos": 2} and not looked
    env.wait(env.op("start_recheck", archivos=[env.fid("omitido.mp4")], agente=AGENT)["id"], "terminado", "error")
    assert looked == [env.fid("omitido.mp4")]                                     # pedido por su nombre: se mira a fondo


def test_next_step_follows_the_real_state(env):
    get = lambda: env.http.get("/api/agent/siguiente", params={"carpeta": str(env.data)}).json()       # noqa: E731
    assert "1 es dudoso" in get()["mensaje"]
    assert [a["texto"] for a in get()["acciones"]][:3] == ["Revisar yo", "Que la IA mire lo dudoso", "Aprobar todo (4)"]     # en detecciones la persona es mas rapida
    p = env.missing("uno_de_dos.mp4")
    assert [a["texto"] for a in get()["acciones"]][:4] == ["Revisar yo", "Que la IA mire lo dudoso", "Decisiones (1)", "Aprobar todo (4)"]      # lo pendiente no frena
    assert [x["estado"] for x in get()["pasos"]] == ["hecho", "actual", "pendiente", "pendiente", "pendiente"]
    env.human("rechazar", propuestas=[p["id"]])
    video(env.data / "CAM1" / "nuevo.mp4", frame())
    assert get()["mensaje"].startswith("Hay 1 archivo sin procesar") and get()["acciones"][0]["op"] == "start_detection"


def test_card_without_data_does_not_invent_a_percentage(env):
    from craix.agent import cards
    from craix.agent.store import AgentStore
    p = env.op("propose_individual_count", id=env.fid("uno_de_dos.mp4"), conteo=2, justificacion=WHY, agente=AGENT)
    assert cards.card(env.svc, env.data, AgentStore(env.data).proposals()[p["id"]])["fiabilidad"] is None


def test_next_step_offers_to_resume_a_paused_job(env):
    from craix.agent import cards
    env.svc.orch._save(env.data, {**env.svc.orch.load(env.data)[-1], "estado": "pausado"})
    last = env.svc.orch.load(env.data)[-1]
    a = cards.next_step(env.svc, env.data)["acciones"]
    assert a[0]["hacer"] != "reanudar" and a[-1]["hacer"] == "reanudar" and a[-1]["enlace"] and a[-1]["trabajo"] == last["id"]      # hay algo mas util que hacer: no se atraviesa
    env.svc.orch._save(env.data, {**last, "estado": "pausado", "tipo": "plan"})
    a = cards.next_step(env.svc, env.data)["acciones"]
    assert a[0]["hacer"] == "reanudar" and a[0]["trabajo"] == last["id"]


def test_approve_all_applies_proposals_and_the_rest(env):
    nxt = lambda: env.http.get("/api/agent/siguiente", params={"carpeta": str(env.data)}).json()       # noqa: E731
    body = {"carpeta": str(env.data), "fase": "deteccion"}
    assert env.http.post("/api/agent/persona/aprobar_todo", json=body).status_code >= 400              # sin nombre no hay responsable
    p = env.missing("uno_de_dos.mp4")
    hard = env.missing("omitido.mp4", box=(0.62, 0.37, 0.19, 0.19))
    st = AgentStoreOf(env)
    st.save_proposal({**st.proposals()[hard["id"]], "critica": True, "motivos_criticos": ["prueba"]})
    a = [x for x in nxt()["acciones"] if x.get("hacer") == "todo"][0]
    assert a["hacer"] == "todo" and any("alerta" in x for x in a["detalle"])
    r = env.http.post("/api/agent/persona/aprobar_todo", json={**body, "persona": "Ana"}).json()["datos"]
    assert r == {"propuestas": 2, "aprobados": r["aprobados"], "fallidas": [], "quedan": 0, "pendientes": []}       # de una sola vez, tambien las que tienen alerta
    assert {st.proposals()[x["id"]]["estado"] for x in (p, hard)} == {"aplicada"}
    assert not [i["id"] for i in env.op("list_processed_files")["items"] if i["estado"] == "pendiente"]
    assert nxt()["acciones"][0].get("op"), nxt()
    assert nxt()["acciones"][0]["op"] == "start_species_classification"


def AgentStoreOf(env):
    from craix.agent.store import AgentStore
    return AgentStore(env.data)


def test_tray_groups_and_flow_goes_on_without_approvals(env):
    get = lambda n: env.http.get(f"/api/agent/{n}", params={"carpeta": str(env.data)}).json()          # noqa: E731
    a = env.missing("uno_de_dos.mp4", confianza=0.9)
    b = env.missing("omitido.mp4", confianza=0.3)
    t = get("bandeja")
    assert [x["id"] for x in t["claras"]] == [a["id"]] and [x["id"] for x in t["dudosas"]] == [b["id"]]
    ids = [i["id"] for i in env.op("list_processed_files")["items"]]
    env.op("mark_reviewed", ids=ids, fase="deteccion", agente=AGENT)
    r = get("siguiente")                                                         # ya no hay nada que avance solo
    assert r["acciones"][0] == {"texto": "Ver decisiones (2)", "hacer": "revisar"}
    env.human("rechazar", propuestas=[b["id"]])
    env.human("aprobar", propuestas=[a["id"]], aplicar=True)
    assert {x["estado"] for x in get("bandeja")["decididas"]} == {"aplicada", "rechazada"}


def test_ready_cameras_do_not_wait_for_the_others(env):
    import shutil
    from types import SimpleNamespace
    (env.data / "CAM2").mkdir()
    shutil.copy(next(env.data.glob("CAM1/detected_images/dos.jpg")), env.data / "CAM2" / "otra.jpg")
    env.detect()
    ran = []
    o = env.svc.orch
    o.svc.engine = SimpleNamespace(available=True)
    o._step_especies = lambda folder, job: ran.append(o._ready(folder, job))
    env.svc.review.approve_many(env.data, [i["id"] for i in env.svc.review.list_items(env.data)["items"] if i["camera"] == "CAM2"], "Ana")
    j = env.op("start_species_classification", agente=AGENT)
    env.wait(j["id"], "esperando_revision")
    assert ran and ran[0] == ["CAM2"]
    env.op("cancel_processing", trabajo=j["id"])


def test_empty_tray_points_to_the_campaign_with_decisions(env, tmp_path):
    p = env.missing("uno_de_dos.mp4", confianza=0.9)
    from craix.agent import cards
    other = tmp_path / "otra"
    other.mkdir()
    assert cards.elsewhere(other.resolve()) == [{"carpeta": str(env.data), "total": 1}] and p["id"]
    assert cards.pending(env.svc, other.resolve())["otras"] == [{"carpeta": str(env.data), "total": 1}]          # el chat lo ofrece ahi mismo
    st = cards.AgentStore(env.data)
    st.save_proposal({**st.proposals()[p["id"]], "creada": "2020-01-01 00:00:00"})
    assert cards.pending(env.svc, other.resolve())["otras"] == [] and cards.elsewhere(other.resolve())           # lo viejo no insiste
    assert "otras" not in env.http.get("/api/agent/bandeja", params={"carpeta": str(env.data)}).json()


def test_the_screen_is_told_when_the_person_asks_to_process(env):
    """Sin este aviso la pantalla se quedaba donde estaba mientras INGA procesaba."""
    seq = env.svc.activity.seq
    j = env.op("start_detection", agente=AGENT)
    env.wait(j["id"], "terminado", "error")
    assert [(e["trabajo"], e["clase"]) for e in env.svc.activity.since(seq) if e["tipo"] == "inicio"] == [(j["id"], "deteccion")]


def test_by_default_only_the_requested_step_runs(env):
    """«Inicie con la campaña» es la deteccion: SpeciesNet no arranca solo despues de aprobar."""
    j = env.op("start_campaign_processing", agente=AGENT)
    assert env.wait(j["id"], "terminado", "error", "esperando_revision")["pasos"] == ["deteccion"]


def plan(env, ok=True, **d):
    return env.op("run_app_action", ok, accion="programar_proceso", datos=d, agente=AGENT)


def test_a_plan_runs_the_steps_the_person_asked_for_in_order(env):
    assert "orden" in plan(env, ok=False, pasos=["especies", "deteccion"])
    assert "No existe el paso" in plan(env, ok=False, pasos=["borrar"])
    assert "No encontré" in plan(env, ok=False, pasos=["deteccion"], campana="no existe")
    p = plan(env, pasos=["deteccion", "aprobar_deteccion", "especies"])
    assert p["estado"] == "pendiente" and p["critica"] and all(j["tipo"] != "plan" for j in env.op("get_job_status"))                      # nada empieza sin el boton
    video(env.data / "CAM1" / "nuevo.mp4", frame(("izq", 255)))
    env.apply(p["id"])
    j = env.op("get_job_status")[-1]
    assert j["tipo"] == "plan" and j["pasos"] == ["espera", "deteccion", "aprobar_deteccion", "especies"]
    j = env.wait(j["id"], "terminado", "error")
    assert j["estado"] == "terminado", j
    assert not any(c.pending_videos for c in env.svc.folders.scan(env.data))
    items = env.svc.review.list_items(env.data)["items"]
    assert j["resultados"]["aprobar_deteccion"]["aprobados"] and all(i["status"] != "pendiente" for i in items)
    assert j["resultados"]["especies"]["clasificados"]
    assert all(i["status"] == "pendiente" for i in env.svc.species.list_items(env.data)["items"])            # no pidio aprobar especies


def test_a_plan_never_approves_what_has_an_alert(env):
    p = env.missing("uno_de_dos.mp4")
    st = AgentStore(env.data)
    st.save_proposal({**st.proposals()[p["id"]], "critica": True, "motivos_criticos": ["prueba"]})
    env.apply(plan(env, pasos=["aprobar_deteccion"])["id"])
    assert env.wait(env.op("get_job_status")[-1]["id"], "terminado", "error")["estado"] == "terminado"
    assert st.proposals()[p["id"]]["estado"] == "pendiente"


def test_a_plan_can_be_stopped_with_undo_and_does_not_restart_alone(env):
    p = plan(env, pasos=["revision", "especies"])
    env.apply(p["id"])
    j = env.op("get_job_status")[-1]
    for _ in range(200):
        if env.op("get_job_status", trabajo=j["id"])["etapa"] == "revision":
            break
        time.sleep(0.05)
    env.human("deshacer", propuestas=[p["id"]])
    assert env.op("get_job_status", trabajo=j["id"])["estado"] == "cancelado"
    AgentStore(env.data).update_table("trabajos", {"T-viejo": {**j, "id": "T-viejo", "estado": "esperando_revision"}})          # crAIX se cerro a mitad
    assert env.op("get_job_status", trabajo="T-viejo")["estado"] == "interrumpido"


def test_a_waiting_plan_goes_before_processing_every_camera(env):
    """Paso de verdad: la persona pidio 3 camaras, el plan esperaba y el boton grande procesaba todas."""
    from craix.agent import cards
    nxt = lambda: cards.next_step(env.svc, env.data)                                                                     # noqa: E731
    for c in ("CAM1", "CAM8", "CAM9"):
        (env.data / c).mkdir(exist_ok=True)
        video(env.data / c / "nuevo.mp4", frame(("izq", 255)))
    p = plan(env, pasos=["deteccion", "aprobar_deteccion"], camaras=["CAM8"])
    a = nxt()["acciones"]
    assert "CAM8" in nxt()["mensaje"] and a[0]["hacer"] == "plan" and a[0]["propuesta"] == p["id"]
    assert not any(x.get("op") == "start_detection" for x in a) and any("a su nombre" in x for x in a[0]["detalle"])
    env.human("rechazar", propuestas=[p["id"]])
    assert not any(x["hacer"] == "plan" for x in nxt()["acciones"] if "hacer" in x)
    p = plan(env, pasos=["deteccion"], camaras=["CAM8"])
    env.apply(p["id"])
    assert env.wait(env.op("get_job_status")[-1]["id"], "terminado", "error")["estado"] == "terminado"
    left = {c.name for c in env.svc.folders.scan(env.data) if c.pending_videos}
    assert "CAM8" not in left and {"CAM1", "CAM9"} <= left                                                                # solo la camara pedida

"""Pruebas de scripts/restablecer_prueba.py (sin interfaz grafica)."""

import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from test_agent import AGENT, env, model_dir  # noqa: E402,F401

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "restablecer_prueba.py"


@pytest.fixture(scope="module")
def reset():
    spec = importlib.util.spec_from_file_location("restablecer_prueba", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # necesario para las dataclasses del script
    spec.loader.exec_module(module)
    return module


def _touch(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")


def test_cameras_without_files_do_not_break(tmp_path, reset):
    """Camaras vacias, con subcarpetas vacias o solo con recortes no deben generar error."""
    (tmp_path / "OTMIN051" / "detected_videos").mkdir(parents=True)          # subcarpetas vacias
    (tmp_path / "OTMIN052").mkdir()                                          # camara vacia
    _touch(tmp_path / "OTMIN053" / "ROI_animal_images" / "a_f1_a1_20250101_000000.jpg")  # solo recortes
    _touch(tmp_path / "OTMIN054" / "ROI_descartados" / "b_f2_a1_20250101_000000.jpg")
    _touch(tmp_path / "OTMIN055" / "no_animals_images" / "c_f3_a1_20250101_000000.jpg")  # solo recorte suelto
    plan = reset.build_plan(tmp_path)
    reset.execute(plan, log=lambda m: None)
    assert not (tmp_path / "OTMIN053" / "ROI_animal_images").exists()
    assert not (tmp_path / "OTMIN054" / "ROI_descartados").exists()
    assert not any((tmp_path / "OTMIN055").rglob("*.jpg"))


def test_full_reset_returns_originals_and_deletes_generated(tmp_path, reset):
    cam = tmp_path / "OTMIN046"
    _touch(cam / "detected_videos" / "05250012.MOV")
    _touch(cam / "no_animals_images" / "05200004.JPG")
    _touch(cam / "ROI_animal_images" / "05250012_f24_a1_20250525_105759.jpg")
    _touch(tmp_path / "video_detections.json")
    _touch(tmp_path / "revision_humana.csv")
    _touch(tmp_path / "_craix_logs" / "etapa1.log")
    (tmp_path / "_respaldo_reset_20261123_101626").mkdir()

    plan = reset.build_plan(tmp_path)
    assert "OTMIN046: 2 archivos vuelven a la raiz" in plan.summary()
    reset.execute(plan, log=lambda m: None)

    assert sorted(p.name for p in tmp_path.rglob("*") if p.is_file()) == ["05200004.JPG", "05250012.MOV"]
    assert (cam / "05250012.MOV").exists() and (cam / "05200004.JPG").exists()


def test_file_in_use_does_not_leave_folder_half_reset(tmp_path, reset, monkeypatch):
    """Un video en uso (WinError 32) no corta todo: se mueven los demas, se avisa y no se borran resultados."""
    _touch(tmp_path / "OTMIN046" / "detected_videos" / "a.MOV")
    _touch(tmp_path / "OTMIN046" / "detected_videos" / "bloqueado.MOV")
    _touch(tmp_path / "OTMIN046" / "no_animals_videos" / "c.MOV")
    _touch(tmp_path / "video_detections.json")
    real_move = reset.shutil.move

    def fake_move(src, dst):
        if src.endswith("bloqueado.MOV"):
            raise PermissionError(32, "El proceso no tiene acceso al archivo porque está siendo utilizado")
        return real_move(src, dst)

    monkeypatch.setattr(reset.shutil, "move", fake_move)
    monkeypatch.setattr(reset.time, "sleep", lambda s: None)
    msgs = []
    failed = reset.execute(reset.build_plan(tmp_path), log=msgs.append)
    assert [p.name for p, _ in failed] == ["bloqueado.MOV"]
    assert (tmp_path / "OTMIN046" / "a.MOV").exists() and (tmp_path / "OTMIN046" / "c.MOV").exists()
    assert (tmp_path / "video_detections.json").exists()          # no se borra nada mientras falte algo
    assert "bloqueado.MOV" in msgs[0]

    monkeypatch.setattr(reset.shutil, "move", real_move)          # ya se libero: repetir termina el trabajo
    assert reset.execute(reset.build_plan(tmp_path), log=msgs.append) == []
    assert (tmp_path / "OTMIN046" / "bloqueado.MOV").exists()
    assert not (tmp_path / "video_detections.json").exists()


def test_detects_running_craix(reset):
    assert reset.craix_running(ports=[1]) is None


# ------------------------------------------------------------------ solo las especies
def test_only_species_go_and_detection_stays(tmp_path, reset, monkeypatch):
    import json
    import zipfile
    from craix.storage import detections_json as dj
    monkeypatch.setattr(reset, "BACKUP_DIR", tmp_path / "copias")
    data = tmp_path / "campaña"
    cam, agent = data / "OTMIN046", data / "_craix_agente"
    _touch(cam / "detected_videos" / "a.MOV")
    _touch(cam / "ROI_animal_images" / "a_f1_a1_20250101_000000.jpg")
    ident = {"modelo": {"etiqueta": "x", "top5": [1]}, "revision": {"etiqueta": "y", "revisor": "Ana"}}
    crop = {"animal_id": 1, "roi_filepath": str(cam / "ROI_animal_images" / "a_f1_a1_20250101_000000.jpg")}
    dj.save(data / "video_detections.json", [{"video_filepath": str(cam / "detected_videos" / "a.MOV"), "roi_detection": {**crop, "identificacion": ident},
                                              "animales": [{**crop, "identificacion": ident}], "conteo": {"individuos_revisado": 1},
                                              "animales_eliminados": [{"animal_id": 2, "identificacion": ident}]}])
    dj.flush()
    for name in ("revision_humana.csv", "revision_especies.csv", "identificacion_especies.csv", "_craix_analitica/proyecto.json"):
        _touch(data / name)
    agent.mkdir()
    put = lambda n, d: (agent / n).write_text(json.dumps(d), encoding="utf-8")                                # noqa: E731
    get = lambda n: json.loads((agent / n).read_text(encoding="utf-8"))                                       # noqa: E731
    put("propuestas.json", {"P-0001": {"tipo": "falso_positivo"}, "P-0002": {"tipo": "especie_lote"}})
    put("mosaicos.json", {"M-0001": {"fase": "especies"}, "M-0002": {"fase": "deteccion"}})
    put("revisados.json", {"especies|a": {"fecha": "x"}, "deteccion|b": {"fecha": "x"}})
    put("contexto.json", {"zona": "Bajo Cauca"})
    put("comportamiento.json", {"a": {}})

    plan = reset.build_species_plan(data)
    assert (plan.predicted, plan.confirmed) == (1, 1) and "Se conserva" in plan.summary()
    assert reset.execute_species(plan, log=lambda m: None) == []

    for rec in (dj.load(data / "video_detections.json")[0], json.loads((data / "video_detections.json").read_text(encoding="utf-8"))[0]):
        assert "identificacion" not in json.dumps(rec) and rec["conteo"] == {"individuos_revisado": 1} and len(rec["animales"]) == 1
    assert (cam / "detected_videos" / "a.MOV").exists() and Path(crop["roi_filepath"]).exists()
    assert (data / "revision_humana.csv").exists() and (data / "_craix_analitica" / "proyecto.json").exists()
    assert not (data / "revision_especies.csv").exists() and not (data / "identificacion_especies.csv").exists()
    assert list(get("propuestas.json")) == ["P-0001"] and list(get("mosaicos.json")) == ["M-0002"] and list(get("revisados.json")) == ["deteccion|b"]
    assert get("contexto.json")["zona"] and not (agent / "comportamiento.json").exists()
    with zipfile.ZipFile(next((tmp_path / "copias").glob("*_especies_*.zip"))) as z:
        assert b"Ana" in z.read("video_detections.json") and "_craix_agente/comportamiento.json" in z.namelist()
    assert not reset.build_species_plan(data).has_work                     # repetir no hace nada


def test_without_a_copy_nothing_is_touched(tmp_path, reset, monkeypatch):
    from craix.storage import detections_json as dj
    dj.save(tmp_path / "video_detections.json", [{"video_filepath": "a.MOV", "animales": [{"identificacion": {"modelo": {"etiqueta": "x"}}}]}])

    def full(folder):
        raise OSError("disco lleno")
    monkeypatch.setattr(reset, "backup_species", full)
    with pytest.raises(OSError):
        reset.execute_species(reset.build_species_plan(tmp_path), log=lambda m: None)
    assert reset.build_species_plan(tmp_path).predicted == 1


def test_species_can_be_identified_again(env, reset, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(reset, "BACKUP_DIR", tmp_path / "copias")
    env.to_species()
    m = env.op("get_review_mosaic", fase="especies")
    env.op("resolve_review_mosaic", mosaico=m["mosaico"], respuestas={"1": "?"}, agente=AGENT)
    before = {i["id"] for i in env.svc.species.list_items(env.data)["items"]}
    reset.execute_species(reset.build_species_plan(env.data), log=lambda m: None)
    assert before and env.svc.species.list_items(env.data)["items"] == []          # vacia hasta volver a identificar
    assert env.svc.progress(env.data)["review"]["done"] and not env.svc.progress(env.data)["species"]["done"]
    env.to_species()
    assert env.op("get_review_mosaic", fase="especies")["mosaico"]
    assert {i["id"] for i in env.svc.species.list_items(env.data)["items"]} == before

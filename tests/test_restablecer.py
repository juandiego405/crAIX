"""Pruebas de scripts/restablecer_prueba.py (sin interfaz grafica)."""

import importlib.util
import sys
from pathlib import Path

import pytest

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

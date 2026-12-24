"""El selector de carpetas corre en un proceso aparte: funciona todas las veces seguidas (antes, Tkinter creado
desde hilos distintos del servidor fallaba a la segunda o tercera vez)."""

import os

import pytest

from craix.api import folder_picker as fp


def _fake_tk(tmp_path, answer):
    d = tmp_path / "fake"
    (d / "tkinter").mkdir(parents=True, exist_ok=True)
    (d / "tkinter" / "__init__.py").write_text(
        "class Tk:\n def withdraw(s): pass\n def attributes(s,*a): pass\n def update(s): pass\n def destroy(s): pass\n",
        encoding="utf-8")
    (d / "tkinter" / "filedialog.py").write_text(f"def askdirectory(**k): return {answer!r}\n", encoding="utf-8")
    return f"import sys; sys.path.insert(0, {str(d)!r})\n"


def test_picker_works_every_time(tmp_path, monkeypatch):
    target = str(tmp_path / "Cámaras ñ")
    monkeypatch.setattr(fp, "_DIALOG", _fake_tk(tmp_path, target) + fp._DIALOG)
    for _ in range(4):
        assert fp.pick_folder(str(tmp_path)) == os.path.normpath(target)


def test_picker_cancel_and_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "_DIALOG", _fake_tk(tmp_path, "") + fp._DIALOG)
    assert fp.pick_folder(None) is None                                  # cancelar
    monkeypatch.setattr(fp, "_DIALOG", _fake_tk(tmp_path, "") + "raise SystemExit('sin pantalla')\n")
    with pytest.raises(fp.PickerError, match="sin pantalla"):
        fp.pick_folder(None)

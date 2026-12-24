"""El arranque no debe romperse: cada funcion que usa main() existe y el modo sin consola funciona."""

import ast
from pathlib import Path

import craix.__main__ as m

SRC = Path(m.__file__).read_text(encoding="utf-8")


def test_every_function_called_in_main_module_is_defined():
    tree = ast.parse(SRC)
    defined = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    called = {n.func.id for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id.startswith("_")}
    assert called <= defined, f"funciones usadas pero no definidas: {called - defined}"


def test_no_console_detection(monkeypatch):
    monkeypatch.setattr(m.sys, "stdout", None)
    assert m._no_console()


def test_launcher_script_compiles():
    launcher = Path(m.__file__).resolve().parents[2] / "scripts" / "crAIX.pyw"
    compile(launcher.read_text(encoding="utf-8"), str(launcher), "exec")


def test_keep_full_speed_is_harmless_off_windows():
    import logging
    m._keep_full_speed(logging.getLogger("prueba"))

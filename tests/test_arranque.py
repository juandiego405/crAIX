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


def test_startup_window_only_when_a_person_opens_craix(monkeypatch):
    from craix import splash
    opened = []
    monkeypatch.setattr(splash.subprocess, "Popen", lambda cmd, **k: opened.append(cmd))
    for quiet in ("--no-browser", "--agente", "--reinicio", "--verificar"):
        splash.start([quiet])
    assert not opened
    splash.start(["--port", "8800"])
    assert len(opened) == 1 and opened[0][-1] == splash.FLAG


def test_without_startup_window_the_page_still_opens(monkeypatch):
    import webbrowser

    from craix import splash
    seen = []
    monkeypatch.setattr(splash, "_proc", None)
    monkeypatch.setattr(webbrowser, "open", seen.append)
    splash.step("x")
    splash.show("http://127.0.0.1:1")
    splash.close()
    assert seen == ["http://127.0.0.1:1"]


def test_startup_window_leaves_if_craix_dies(monkeypatch):
    from craix import splash
    monkeypatch.setattr(splash, "_proc", None)
    splash.start([])
    proc = splash._proc
    try:
        proc.stdin.close()                      # lo que pasa cuando crAIX se cierra o falla
        assert proc.wait(20) == 0
    finally:
        proc.poll() is None and proc.kill()
        splash._proc = None


def test_startup_frames_spin():
    from craix import splash
    art = splash.coin(60)
    a, b = splash.frame(art, 60, 0), splash.frame(art, 60, splash.TURN_S / 2)
    assert a.size == (60, 60) and a.tobytes() != b.tobytes()
    assert splash.frame(art, 60, 0, spin=False).tobytes() == a.tobytes()

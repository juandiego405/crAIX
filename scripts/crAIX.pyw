"""
Abre crAIX sin ventana de consola (lo usa el acceso directo con pythonw.exe).
Para ver los mensajes en una consola, use crAIX.bat. El registro queda en logs\\crAIX.log.
Cada paso del arranque se anota en logs\\arranque.log: si crAIX no abre, ahi queda el motivo.
"""
import datetime
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs" / "arranque.log"


def note(text: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S} | {text}\n")
    except OSError:
        pass


def fail(text: str) -> None:
    note(text)
    try:
        from craix import splash
        splash.close()                     # siempre al frente: taparia el aviso
    except Exception:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"crAIX no pudo abrir.\n\n{text[-900:]}\n\nDetalle en {LOG}", "crAIX", 0x10)
    except Exception:
        pass


try:
    note(f"inicio · python {sys.version.split()[0]} · {sys.executable}")
    sys.path.insert(0, str(ROOT / "src"))
    os.chdir(ROOT)
    from craix import splash  # noqa: E402
    splash.start(sys.argv[1:])             # la ventana de inicio sale antes de cargar lo demas
    from craix.__main__ import main  # noqa: E402
    note("modulos cargados; arrancando servidor")
    main()
    note("crAIX terminó")
except SystemExit as exc:
    note(f"salida ({exc.code})")
except BaseException:
    fail(traceback.format_exc())

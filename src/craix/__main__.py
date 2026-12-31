"""Punto de entrada: `python -m craix` levanta el servidor local y abre la interfaz en el navegador."""

from __future__ import annotations

import sys

from . import splash

if __name__ == "__main__":                 # python -m craix (crAIX.bat): la ventana de inicio sale antes de cargar lo demas
    splash.start(sys.argv[1:])

import argparse  # noqa: E402
import json
import os
import socket
import time
import urllib.error
import urllib.request
import threading

import uvicorn

from . import __version__, compilacion
from .api.server import create_app
from .config import load_settings
from .logging_setup import get_logger, setup_console_logging


def _verify(settings) -> int:
    """
    Prueba de instalacion (crAIX.exe --verificar; empaquetar.bat la corre antes de entregar). Revisa cada pieza que
    el empaquetado tiene que llevar, para que una que falte se descubra aqui y no en el PC de otra persona.
    Devuelve 0 si todo lo obligatorio funciona.
    """
    from pathlib import Path

    import numpy as np
    from PIL import Image

    from .paths import project_root, resolve

    errors = 0

    def check(name: str, fn, required: bool = True) -> None:
        nonlocal errors
        try:
            detail = fn()
            print(f"[OK] {name}" + (f": {detail}" if detail else ""))
        except Exception as exc:  # noqa: BLE001 - se informa cualquier fallo
            print(f"[{'ERROR' if required else 'AVISO'}] {name}: {type(exc).__name__}: {exc}")
            if required:
                errors += 1

    def detector():
        from .detection.megadetector import Detector
        det_cfg = settings.section("detector")
        d = Detector(settings.model_path, float(det_cfg["confidence_threshold"]), bool(det_cfg["force_cpu"]), half=bool(det_cfg.get("fp16")))
        d.detect(Image.fromarray(np.zeros((720, 1280, 3), dtype=np.uint8)), "verificacion")
        return f"funciona en {d.device_name}"

    def species():
        from .pipeline.stage3 import SpeciesEngine
        from .species.classifier import IMG_SIZE
        eng = SpeciesEngine(settings)
        clf = eng.classifier()
        clf.predict([np.zeros((IMG_SIZE, IMG_SIZE, 3), dtype=np.float32)])
        return f"{eng.taxonomy().info.get('version', '')} en {clf.device_name}"

    def interface():
        from .api import server
        static = Path(server.__file__).with_name("static")
        missing = [f for f in ("index.html", "app.js", "styles.css", "dark.css") if not (static / f).exists()]
        if missing:
            raise FileNotFoundError("faltan " + ", ".join(missing))
        return None

    def folder_picker():
        import tkinter  # noqa: F401  «Examinar» abre el selector de carpetas de Windows con tkinter
        from tkinter import filedialog  # noqa: F401
        return None

    def analytics():
        from .ecology import catalogs, geo
        from .ecology.timeutil import valid_tz
        n = len(catalogs.divipola()["municipios"])
        if not n:
            raise FileNotFoundError("no se encontraron los municipios (DIVIPOLA)")
        if not valid_tz("America/Bogota"):
            raise RuntimeError("no se encontro la zona horaria America/Bogota (paquete tzdata)")
        x, y = geo.to_projected(6.25, -75.56, 9377)      # Medellin en el origen nacional (PROJ)
        if not (4_000_000 < x < 6_000_000):
            raise RuntimeError(f"transformacion de coordenadas incorrecta ({x:.0f}, {y:.0f})")
        return f"{n} municipios, zonas horarias y coordenadas"

    def videos():
        import imageio_ffmpeg
        exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if not exe.exists():
            raise FileNotFoundError(str(exe))
        return "videos con recuadros en H.264 con audio"

    def templates():
        from .ecology.export import _templates_dir as sib_dir
        folder = sib_dir()
        n = len(list(folder.glob("*.xlsx"))) if folder.exists() else 0
        if not n:
            raise FileNotFoundError("no hay plantilla SiB cargada; se puede cargar desde Analitica")
        return f"{n} plantilla(s) SiB"

    print(f"crAIX {compilacion.label()} · carpeta {project_root()}")
    check("MegaDetector", detector)
    check("SpeciesNet", species)
    check("Interfaz", interface)
    check("Selector de carpetas", folder_picker)
    check("Analitica", analytics)
    check("Exportar videos con recuadros", videos, required=False)
    check("Plantilla SiB", templates, required=False)
    if not resolve("config/settings.yaml").exists():
        print("[AVISO] No hay config/settings.yaml: se usan los valores por defecto.")
    print(f"[OK] crAIX {__version__} listo." if not errors else f"[ERROR] crAIX {__version__}: {errors} prueba(s) fallaron.")
    return 1 if errors else 0


def _free_port(host: str, preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((host, port)) != 0:
                return port
    raise RuntimeError("No hay puertos libres para iniciar crAIX.")


# Sin proxy: en redes corporativas urllib usaria el proxy del sistema incluso para 127.0.0.1.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _running_instance(host: str, port: int) -> dict | None:
    """Datos del crAIX que ya esta abierto en ese puerto (doble clic repetido en el acceso directo), o None."""
    try:
        with _OPENER.open(f"http://{host}:{port}/api/ping", timeout=3) as resp:
            info = json.loads(resp.read().decode("utf-8"))
            return info if info.get("app") == "craix" else None
    except Exception:
        return None


def _ask_to_close(host: str, port: int) -> str:
    """Pide a otra copia de crAIX que se cierre. Devuelve 'cerrado', 'procesando' o 'no_soportado'."""
    req = urllib.request.Request(f"http://{host}:{port}/api/shutdown", data=b"", method="POST")
    try:
        with _OPENER.open(req, timeout=3):
            pass
    except urllib.error.HTTPError as exc:
        return "procesando" if exc.code == 409 else "no_soportado"
    except Exception:
        return "no_soportado"
    for _ in range(40):                    # espera a que suelte el puerto
        time.sleep(0.25)
        if _running_instance(host, port) is None:
            return "cerrado"
    return "no_soportado"


def _log_dir():
    """
    Carpeta del registro sin consola: logs/ dentro de la carpeta de crAIX (facil de encontrar y de enviar);
    si no se puede escribir ahi (programa instalado en Archivos de programa), %LOCALAPPDATA%\\crAIX\\logs.
    """
    from pathlib import Path
    from .paths import project_root
    candidates = [] if getattr(sys, "frozen", False) else [project_root() / "logs"]
    candidates.append(Path(os.environ.get("LOCALAPPDATA") or str(Path.home())) / "crAIX" / "logs")
    for d in candidates:
        try:
            d.mkdir(parents=True, exist_ok=True)
            (d / ".prueba").write_text("ok", encoding="utf-8")
            (d / ".prueba").unlink()
            return d
        except OSError:
            continue
    return candidates[-1]


def _keep_full_speed(log) -> None:
    """
    Windows 11 pone en «modo de eficiencia» (EcoQoS: menos velocidad de CPU, nucleos de ahorro) a los procesos
    que no tienen ventana. Sin consola crAIX quedaria asi y la lectura de video y la preparacion de cada cuadro
    se vuelven muy lentas aunque MegaDetector corra en la GPU. Aqui crAIX pide expresamente velocidad completa.
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class PowerThrottlingState(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # Firmas completas: sin ellas ctypes recorta el HANDLE de 64 bits y la llamada falla.
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.SetPriorityClass.restype = wintypes.BOOL
        proc = k32.GetCurrentProcess()
        # PROCESS_POWER_THROTTLING_EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION con StateMask 0 = nunca limitar
        state = PowerThrottlingState(1, 0x1 | 0x4, 0)
        ok = k32.SetProcessInformation(proc, 4, ctypes.byref(state), ctypes.sizeof(state))   # ProcessPowerThrottling
        err = ctypes.get_last_error()
        prio = k32.SetPriorityClass(proc, 0x00008000)                                         # ABOVE_NORMAL
        log.info(f"Rendimiento: modo de eficiencia de Windows "
                 f"{'desactivado' if ok else f'no se pudo desactivar (error {err})'}; "
                 f"prioridad {'por encima de lo normal' if prio else 'normal'}.")
    except Exception as exc:
        log.warning(f"No se pudo ajustar el rendimiento del proceso: {exc}")


def _no_console() -> bool:
    """Abierto sin ventana de consola (pythonw.exe o el .exe empaquetado sin consola)."""
    return sys.stdout is None or sys.stderr is None or os.path.basename(sys.executable).lower() == "pythonw.exe"


def _redirect_output() -> None:
    """Sin consola, todo lo que crAIX y uvicorn escriban va a %LOCALAPPDATA%\\crAIX\\logs\\crAIX.log."""
    path = _log_dir() / "crAIX.log"
    try:
        if path.exists() and path.stat().st_size > 5_000_000:      # no crece sin limite
            path.replace(path.with_suffix(".anterior.log"))
    except OSError:
        pass
    fh = open(path, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = fh


def _message(text: str, error: bool = True) -> None:
    """Ventana de aviso de Windows (sin consola no hay otro lugar donde mostrar un error)."""
    splash.close()                         # siempre al frente: taparia el aviso
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "crAIX", 0x10 if error else 0x40)
    except Exception:
        pass


def _open_page(app, host: str, port: int, browser: bool) -> None:
    """Abre el navegador cuando el servidor ya responde y retira la ventana de inicio cuando la pagina se ve."""
    splash.step("Preparando la interfaz…")
    for _ in range(240):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            if s.connect_ex((host, port)) == 0:
                break
        time.sleep(0.25)
    if browser:
        splash.show(f"http://{host}:{port}")
        time.sleep(0.8)
        for _ in range(40):
            if app.state.seen_page:
                break
            time.sleep(0.25)
    splash.close()


def _show_open(url: str) -> None:
    """crAIX ya estaba abierto: solo se muestra."""
    splash.show(url)
    time.sleep(0.8)
    splash.close()


def _idle_watchdog(app, minutes: float, log) -> None:
    """
    Sin consola no hay ventana que cerrar: crAIX se apaga solo cuando ya no hay ninguna pestaña abierta
    durante `minutes` minutos y no esta procesando, identificando especies ni calculando recorridos.
    """
    limit, first_limit = minutes * 60, max(minutes * 60, 600)
    last_tick = time.monotonic()
    while True:
        time.sleep(15)
        now = time.monotonic()
        if now - last_tick > 60:            # el equipo estuvo suspendido: se da tiempo a la pestaña
            app.state.last_seen = now
        last_tick = now
        if app.state.busy() or now < getattr(app.state, "agent_until", 0):
            continue
        idle = now - app.state.last_seen
        if idle > (limit if app.state.seen_page else first_limit):
            log.info("No hay ninguna pestaña de crAIX abierta; se cierra crAIX.")
            from .storage import detections_json
            detections_json.flush()
            os._exit(0)


def main() -> None:
    windowless = _no_console()
    if windowless:
        _redirect_output()
    try:
        _main(windowless)
    except SystemExit:
        raise
    except Exception as exc:
        if windowless:
            import traceback
            traceback.print_exc()
            _message(f"crAIX no pudo iniciar:\n\n{exc}\n\nDetalle en {_log_dir() / 'crAIX.log'}")
        raise


def _main(windowless: bool) -> None:
    parser = argparse.ArgumentParser(prog="craix", description="crAIX - camaras trampa con IA")
    parser.add_argument("--config", help="Ruta a settings.yaml (opcional)")
    parser.add_argument("--port", type=int, help="Puerto local (por defecto el de settings.yaml)")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador automaticamente")
    parser.add_argument("--agente", action="store_true",
                        help="Lo abre el servidor MCP: sin navegador y sin precargar el modelo; se cierra solo "
                             "cuando nadie lo usa y no hay trabajos en curso")
    parser.add_argument("--reinicio", action="store_true",
                        help="Reapertura tras un reinicio (restablecer_prueba): no abre otra pestaña, la que estaba "
                             "abierta se recarga sola; si nadie vuelve, se cierra como siempre por inactividad")
    parser.add_argument("--verificar", action="store_true",
                        help="Carga el modelo, muestra el equipo detectado y termina (prueba de instalacion)")
    args = parser.parse_args()
    no_browser_exit = args.no_browser and not args.agente
    args.no_browser = args.no_browser or args.agente

    setup_console_logging()
    log = get_logger("craix.main")
    _keep_full_speed(log)
    settings = load_settings(args.config)

    if args.verificar:
        if not windowless:
            sys.exit(_verify(settings))
        # Doble clic o «crAIX.exe --verificar» sin redirigir la salida: el .exe no tiene consola, asi que el
        # resultado se muestra en una ventana (y queda tambien en crAIX.log).
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = _verify(settings)
        print(buf.getvalue())
        _message("\n".join(ln for ln in buf.getvalue().splitlines() if ln.startswith("[")), error=bool(code))
        sys.exit(code)

    srv = settings.section("server")
    host = srv["host"]
    preferred = args.port or int(srv["port"])

    # Si esta misma copia de crAIX ya esta corriendo, solo se abre de nuevo la interfaz (no se carga otra
    # copia del modelo). Si la que esta abierta es otra (una version anterior, o el programa empaquetado), se
    # le pide que se cierre para que se vea la version de esta carpeta.
    from .api.server import BUILD_ID
    other = _running_instance(host, preferred)
    if other and other.get("build") == BUILD_ID:
        log.info("crAIX ya esta abierto; se muestra la interfaz.")
        if not args.no_browser and not args.reinicio:
            _show_open(f"http://{host}:{preferred}")
        return
    if other:
        where = other.get("folder") or "otra ubicacion"
        log.warning(f"Hay otro crAIX abierto (version {other.get('version', '?')}, {where}); se cierra para abrir este.")
        result = _ask_to_close(host, preferred)
        if result == "procesando":
            log.warning("El otro crAIX esta procesando; no se interrumpe. Se muestra ese. "
                        "Cuando termine, cierre su ventana y vuelva a abrir crAIX.")
            if not args.no_browser:
                _show_open(f"http://{host}:{preferred}")
            return
        if result == "no_soportado":
            log.warning("No se pudo cerrar el otro crAIX (version anterior); este se abre en otro puerto. "
                        "Cierre la ventana del anterior cuando pueda.")

    port = _free_port(host, preferred)
    url = f"http://{host}:{port}"

    log.info(f"crAIX {__version__} - abriendo {url}")
    if not settings.model_path.exists():
        log.warning(f"No se encontro el modelo en {settings.model_path}. Copie md_v5a.0.0.pt en models/.")

    app = create_app(settings)
    browser = bool(srv.get("open_browser", True)) and not args.no_browser and not args.reinicio
    threading.Thread(target=_open_page, args=(app, host, port, browser), name="craix-abrir", daemon=True).start()
    # MegaDetector se carga de una vez al abrir crAIX, sin esperar a «Iniciar detección».
    if srv.get("preload_model", True) and settings.model_path.exists() and not args.agente:
        threading.Thread(target=app.state.preload, name="craix-precarga", daemon=True).start()
    minutes = float(srv.get("auto_exit_minutes", 3))
    if minutes > 0 and not no_browser_exit:
        threading.Thread(target=_idle_watchdog, args=(app, minutes, log), name="craix-inactividad", daemon=True).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
